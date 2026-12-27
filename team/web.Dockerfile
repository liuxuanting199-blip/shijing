FROM eclipse-temurin:17-jre
WORKDIR /srv
COPY target/team.jar /srv/app.jar
USER 10002:10002
ENTRYPOINT ["java","-Xmx420m","-jar","/srv/app.jar"]
